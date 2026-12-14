const userSelect = document.querySelector('#user-select');
const refreshButton = document.querySelector('#refresh-button');
const themeToggle = document.querySelector('#theme-toggle');
const themeLabel = document.querySelector('#theme-label');
const statusMessage = document.querySelector('#status');
const movieGrid = document.querySelector('#movie-grid');
const resultCount = document.querySelector('#result-count');
const featuredDescription = document.querySelector('#featured-description');
const featuredMeta = document.querySelector('#featured-meta');
const ratingPanel = document.querySelector('#rating-panel');
const ratingForm = document.querySelector('#rating-form');
const movieSearch = document.querySelector('#movie-search');
const movieSearchResults = document.querySelector('#movie-search-results');
const selectedMovieLabel = document.querySelector('#selected-movie');
const ratingValue = document.querySelector('#rating-value');
const submitRating = document.querySelector('#submit-rating');
const resetProfileButton = document.querySelector('#reset-profile-button');
const ratingStatus = document.querySelector('#rating-status');
const ratingTotal = document.querySelector('#rating-total');
const averageRating = document.querySelector('#average-rating');
const genreSignals = document.querySelector('#genre-signals');
const ratingDistribution = document.querySelector('#rating-distribution');
const recommendationLayout = document.querySelector('.recommendation-layout');
const learningSteps = [...document.querySelectorAll('#learning-steps li')];
const learningNodes = [...document.querySelectorAll('.network-layer')];
const learningEdges = [...document.querySelectorAll('.network-link')];
const networkPanel = document.querySelector('.network-panel');
const networkLiveText = document.querySelector('.network-live span');

const THEME_STORAGE_KEY = 'cinevetores.theme';

let selectedMovie = null;
let searchTimeout = null;
let searchController = null;

function applyTheme(theme) {
    const isLight = theme === 'light';
    document.documentElement.dataset.theme = isLight ? 'light' : 'dark';
    document.documentElement.style.colorScheme = isLight ? 'light' : 'dark';
    themeToggle.setAttribute('aria-label', isLight ? 'Ativar sala de projeção' : 'Ativar modo claro');
    themeLabel.textContent = isLight ? 'Luzes apagadas' : 'Matinê';
    themeToggle.dataset.lights = isLight ? 'off' : 'on';
    document.querySelector('meta[name="theme-color"]').content = isLight ? '#F9F6F0' : '#121212';
}

try {
    applyTheme(localStorage.getItem(THEME_STORAGE_KEY) || 'dark');
} catch (error) {
    console.warn('Não foi possível carregar a preferência de tema:', error);
    applyTheme('dark');
}

themeToggle.addEventListener('click', () => {
    const nextTheme = document.documentElement.dataset.theme === 'light' ? 'dark' : 'light';
    applyTheme(nextTheme);
    try {
        localStorage.setItem(THEME_STORAGE_KEY, nextTheme);
    } catch (error) {
        setStatus(`O tema foi alterado, mas não pôde ser salvo: ${error.message}`, 'error');
    }
});

async function getJson(url, options = {}) {
    const response = await fetch(url, options);
    const body = await response.json();

    if (!response.ok) {
        throw new Error(body.error || `A requisição falhou (${response.status}).`);
    }

    return body;
}

function setStatus(message, state = 'normal') {
    statusMessage.textContent = message;
    statusMessage.dataset.state = state;
}

function setRatingStatus(message, state = 'normal') {
    ratingStatus.textContent = message;
    ratingStatus.dataset.state = state;
}

function setLearningStep(index, state) {
    learningSteps[index].dataset.state = state;
    learningNodes[index].dataset.state = state;
    if (index > 0) {
        learningEdges
            .filter((edge) => Number(edge.dataset.edge) === index - 1)
            .forEach((edge) => {
                edge.dataset.state = state;
            });
    }
    if (state === 'active') {
        networkPanel.classList.add('is-learning');
        networkLiveText.textContent = 'reajustando perfil';
    } else if (index === learningSteps.length - 1 && state === 'done') {
        networkPanel.classList.remove('is-learning');
        networkLiveText.textContent = 'perfil atualizado';
    }
}

function resetLearningSteps() {
    learningSteps.forEach((step) => delete step.dataset.state);
    learningNodes.forEach((node) => delete node.dataset.state);
    learningEdges.forEach((edge) => delete edge.dataset.state);
    networkPanel.classList.remove('is-learning');
    networkLiveText.textContent = 'aguardando nota';
}

function stopLearningWithError() {
    learningSteps.forEach((step) => {
        if (step.dataset.state === 'active') delete step.dataset.state;
    });
    learningNodes.forEach((node) => {
        if (node.dataset.state === 'active') delete node.dataset.state;
    });
    learningEdges.forEach((edge) => {
        if (edge.dataset.state === 'active') delete edge.dataset.state;
    });
    networkPanel.classList.remove('is-learning');
    networkLiveText.textContent = 'atualização interrompida';
}

function isSanappSelected() {
    return userSelect.value === 'sanapp';
}

function updateSanappOption(ratingCount) {
    const option = [...userSelect.options].find((item) => item.value === 'sanapp');
    if (option) {
        option.textContent = `Sanapp · ${ratingCount} avaliações`;
    }
}

function renderProfile(profile) {
    ratingTotal.textContent = String(profile.ratingCount);
    averageRating.textContent = typeof profile.averageRating !== 'number'
        ? '—'
        : profile.averageRating.toFixed(1);
    updateSanappOption(profile.ratingCount);
    genreSignals.replaceChildren();

    if (!profile.genreSignals?.length) {
        genreSignals.setAttribute('aria-label', 'Ainda não há preferências por gênero');
        const empty = document.createElement('span');
        empty.className = 'muted';
        empty.textContent = 'Avalie filmes para construir seu gráfico de gêneros.';
        genreSignals.append(empty);
    } else {
        genreSignals.setAttribute(
            'aria-label',
            profile.genreSignals
                .map((signal) => `${signal.genre}: ${signal.score.toFixed(1)}`)
                .join(', '),
        );
        profile.genreSignals.slice(0, 8).forEach((signal) => {
            const row = document.createElement('div');
            row.className = 'genre-row';
            row.setAttribute(
                'aria-label',
                `${signal.genre}: ${signal.score < 0 ? 'sinal negativo' : 'sinal positivo'}, ${signal.score.toFixed(1)}`,
            );

            const label = document.createElement('span');
            label.className = 'genre-label';
            label.textContent = signal.genre;

            const track = document.createElement('span');
            track.className = 'genre-track';
            const bar = document.createElement('span');
            bar.className = 'genre-bar';
            bar.dataset.sentiment = signal.score < 0 ? 'dislike' : 'like';
            bar.style.width = `${Math.min(50, Math.abs(signal.score) * 25)}%`;
            bar.style[signal.score < 0 ? 'right' : 'left'] = '50%';
            track.append(bar);

            const value = document.createElement('span');
            value.className = 'genre-value';
            value.textContent = `${signal.score > 0 ? '+' : ''}${signal.score.toFixed(1)}`;
            row.append(label, track, value);
            genreSignals.append(row);
        });
    }

    ratingDistribution.replaceChildren();
    const distribution = profile.ratingDistribution
        ?? [1, 2, 3, 4, 5].map((rating) => ({ rating, count: 0 }));
    const largestCount = Math.max(1, ...distribution.map((item) => item.count));
    ratingDistribution.setAttribute(
        'aria-label',
        distribution.map((item) => `nota ${item.rating}: ${item.count}`).join(', '),
    );
    distribution.forEach((item) => {
        const column = document.createElement('div');
        column.className = 'rating-column';
        column.setAttribute('aria-label', `Nota ${item.rating}: ${item.count} filmes`);

        const count = document.createElement('span');
        count.className = 'rating-column-count';
        count.textContent = String(item.count);

        const track = document.createElement('span');
        track.className = 'rating-column-track';
        const bar = document.createElement('span');
        bar.className = 'rating-column-bar';
        bar.style.height = item.count
            ? `${Math.max(8, (item.count / largestCount) * 100)}%`
            : '3px';
        track.append(bar);

        const label = document.createElement('span');
        label.className = 'rating-column-label';
        label.textContent = `${item.rating} 🍿`;
        column.append(count, track, label);
        ratingDistribution.append(column);
    });
}

function renderFeaturedMovie(movie) {
    featuredMeta.replaceChildren();

    if (!movie) {
        featuredDescription.textContent = 'Avalie alguns filmes para encontrar uma recomendação feita para você.';
        return;
    }

    featuredDescription.textContent = `Uma recomendação de ${movie.genres[0]?.toLowerCase() || 'cinema'} escolhida a partir do seu perfil.`;

    const rating = document.createElement('span');
    rating.className = 'feature-rating';
    rating.textContent = movie.averageRating
        ? `★ ${movie.averageRating.toFixed(1)} no MovieLens`
        : 'Ainda sem nota média';
    const genres = document.createElement('span');
    genres.className = 'feature-genres';
    genres.textContent = movie.genres.join(' · ') || 'Gêneros não informados';
    featuredMeta.append(rating, genres);
}

function createMovieCard(movie) {
    const card = document.createElement('article');
    card.className = 'movie-card';

    const details = document.createElement('div');
    details.className = 'movie-details';
    const title = document.createElement('h3');
    title.textContent = movie.title;
    const genres = document.createElement('p');
    genres.className = 'genres';
    genres.textContent = movie.genres.length ? movie.genres.join(' · ') : 'Gêneros não informados';

    const meta = document.createElement('div');
    meta.className = 'movie-meta';
    const rating = document.createElement('span');
    rating.className = 'movie-rating';
    rating.textContent = movie.averageRating
        ? `★ ${movie.averageRating.toFixed(1)}`
        : 'Sem nota';
    const similarity = document.createElement('span');
    similarity.className = 'movie-score';
    similarity.textContent = `similaridade ${movie.score.toFixed(3)}`;
    meta.append(rating, similarity);

    details.append(title, genres, meta);
    card.append(details);
    return card;
}

function renderRecommendations(result) {
    movieGrid.replaceChildren();
    result.items.forEach((movie) => movieGrid.append(createMovieCard(movie)));
    renderFeaturedMovie(result.items[0]);
    resultCount.textContent = `${result.items.length} filmes`;
}

async function loadRecommendations() {
    const userId = userSelect.value;
    if (!userId) return;

    refreshButton.disabled = true;
    movieGrid.replaceChildren();
    resultCount.textContent = '';
    setStatus('Buscando vizinhos vetoriais no Qdrant…');

    try {
        const result = await getJson(`/api/recommendations?userId=${encodeURIComponent(userId)}`);
        renderRecommendations(result);
        if (isSanappSelected()) {
            renderProfile(result.profile);
            setStatus(result.items.length
                ? 'Recomendações atualizadas com o perfil Sanapp.'
                : 'Avalie alguns filmes para começar a personalizar as recomendações.');
        } else {
            setStatus(result.items.length
                ? 'Recomendações calculadas a partir do perfil selecionado.'
                : 'Nenhum filme novo encontrado para este perfil.');
        }
    } catch (error) {
        setStatus(error.message, 'error');
    } finally {
        refreshButton.disabled = false;
    }
}

function renderMovieSearchResults(movies) {
    movieSearchResults.replaceChildren();
    if (!movies.length) {
        const empty = document.createElement('p');
        empty.className = 'search-empty';
        empty.textContent = 'Nenhum filme encontrado.';
        movieSearchResults.append(empty);
        movieSearchResults.hidden = false;
        return;
    }

    movies.forEach((movie) => {
        const option = document.createElement('button');
        option.type = 'button';
        option.className = 'movie-search-option';
        option.setAttribute('role', 'option');
        const title = document.createElement('span');
        title.textContent = movie.title;
        const genres = document.createElement('small');
        genres.textContent = movie.genres.join(' · ') || 'Gêneros não informados';
        option.append(title, genres);
        option.addEventListener('click', () => {
            selectedMovie = movie;
            movieSearch.value = movie.title;
            selectedMovieLabel.textContent = `Selecionado: ${movie.title}`;
            movieSearchResults.hidden = true;
        });
        movieSearchResults.append(option);
    });
    movieSearchResults.hidden = false;
}

async function searchMovies() {
    const query = movieSearch.value.trim();
    selectedMovie = null;
    selectedMovieLabel.textContent = 'Nenhum filme selecionado';
    movieSearchResults.replaceChildren();
    movieSearchResults.hidden = true;
    if (query.length < 2) return;

    if (searchController) searchController.abort();
    searchController = new AbortController();
    try {
        const result = await getJson(`/api/movies?q=${encodeURIComponent(query)}`, {
            signal: searchController.signal,
        });
        renderMovieSearchResults(result.movies);
    } catch (error) {
        if (error.name !== 'AbortError') setRatingStatus(error.message, 'error');
    }
}

function handleMovieSearchInput() {
    clearTimeout(searchTimeout);
    if (searchController) searchController.abort();
    searchTimeout = setTimeout(searchMovies, 250);
}

async function submitMovieRating(event) {
    event.preventDefault();
    if (!selectedMovie) {
        setRatingStatus('Busque e selecione um filme antes de avaliar.', 'error');
        return;
    }

    submitRating.disabled = true;
    resetProfileButton.disabled = true;
    refreshButton.disabled = true;
    resetLearningSteps();
    setLearningStep(0, 'active');
    setRatingStatus('Salvando a avaliação e atualizando o perfil de Sanapp…');

    try {
        const saved = await getJson('/api/ratings', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                movieId: selectedMovie.id,
                rating: Number(ratingValue.value),
            }),
        });
        setLearningStep(0, 'done');
        setLearningStep(1, 'done');
        renderProfile(saved.profile);
        setRatingStatus(`Nota ${saved.rating.value} salva para ${saved.rating.title}. O vetor de Sanapp foi atualizado.`);

        setLearningStep(2, 'active');
        setStatus('Consultando novamente os filmes mais próximos no Qdrant…');
        const result = await getJson('/api/recommendations?userId=sanapp');
        renderRecommendations(result);
        renderProfile(result.profile);
        setLearningStep(2, 'done');
        setLearningStep(3, 'done');
        setStatus(`${result.items.length} recomendações atualizadas para Sanapp.`);

        selectedMovie = null;
        movieSearch.value = '';
        selectedMovieLabel.textContent = 'Nenhum filme selecionado';
        movieSearchResults.replaceChildren();
        movieSearchResults.hidden = true;
    } catch (error) {
        stopLearningWithError();
        setRatingStatus(error.message, 'error');
        setStatus('Não foi possível concluir a atualização das recomendações.', 'error');
    } finally {
        submitRating.disabled = false;
        resetProfileButton.disabled = false;
        refreshButton.disabled = false;
    }
}

async function resetSanappProfile() {
    const confirmed = window.confirm(
        'Isso apagará as avaliações e o perfil pessoal do Sanapp. Os filmes e vetores do catálogo não serão removidos. Continuar?',
    );
    if (!confirmed) return;

    resetProfileButton.disabled = true;
    submitRating.disabled = true;
    refreshButton.disabled = true;

    try {
        const result = await getJson('/api/ratings', { method: 'DELETE' });
        if (searchController) searchController.abort();
        clearTimeout(searchTimeout);
        selectedMovie = null;
        movieSearch.value = '';
        selectedMovieLabel.textContent = 'Nenhum filme selecionado';
        movieSearchResults.replaceChildren();
        movieSearchResults.hidden = true;
        resetLearningSteps();
        renderProfile(result.profile);
        setRatingStatus(result.deletedRatings
            ? `Perfil zerado; ${result.deletedRatings} avaliação${result.deletedRatings === 1 ? ' removida' : 'ções removidas'}.`
            : 'Perfil já estava zerado; nenhuma avaliação foi removida.');
        await loadRecommendations();
    } catch (error) {
        setRatingStatus(error.message, 'error');
    } finally {
        resetProfileButton.disabled = false;
        submitRating.disabled = false;
        refreshButton.disabled = false;
    }
}

function updateProfileControls() {
    const showSanappPanel = isSanappSelected();
    ratingPanel.hidden = !showSanappPanel;
    recommendationLayout.classList.toggle('has-learning-panel', showSanappPanel);
    if (!showSanappPanel) {
        setRatingStatus('');
        resetLearningSteps();
    }
}

async function initialize() {
    try {
        const result = await getJson('/api/users');
        userSelect.replaceChildren();
        result.users.forEach((user) => {
            const option = document.createElement('option');
            option.value = user.id;
            option.textContent = `${user.name} · ${user.ratingsCount} avaliações`;
            userSelect.append(option);
        });

        userSelect.disabled = result.users.length === 0;
        refreshButton.disabled = result.users.length === 0;
        userSelect.addEventListener('change', () => {
            updateProfileControls();
            loadRecommendations();
        });
        refreshButton.addEventListener('click', loadRecommendations);
        movieSearch.addEventListener('input', handleMovieSearchInput);
        ratingForm.addEventListener('submit', submitMovieRating);
        resetProfileButton.addEventListener('click', resetSanappProfile);

        if (result.users.length) {
            userSelect.value = 'sanapp';
            updateProfileControls();
            await loadRecommendations();
        } else {
            setStatus('Não há perfis treinados. Execute npm run train.', 'error');
        }
    } catch (error) {
        setStatus(`${error.message} Inicie o Qdrant e execute npm run train.`, 'error');
    }
}

initialize();
